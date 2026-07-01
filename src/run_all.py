"""Run the ETL pipeline using in-memory DataFrames end to end."""
from concurrent.futures import ProcessPoolExecutor
import sys
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ETL = ROOT / "etl"
sys.path.insert(0, str(ETL))

from allocItems import normalize_c00_activity_info
from allocPart2 import join_part2
from allocPartX import join_partx
from allocation import join_allocations
from input_files import find_federal_workpaper, find_partner_info_capital
from k2Part2 import read_named_range as read_k2part2_range, transform_k2part2
from k2PartX import read_named_range as read_k2partx_range, transform_k2partx
from make_workbook import build_workbook
from partnerPercentages import read_partner_percentages

_TIMINGS: list[tuple[str, float]] = []


def _run_alloc_items_worker(federal_workbook: str, activity_output_csv: str):
    start = time.perf_counter()
    alloc_result = normalize_c00_activity_info(
        Path(federal_workbook),
        Path(activity_output_csv),
    )
    return alloc_result["dataframe"], time.perf_counter() - start


def _run_partner_percentages_worker(partner_workbook: str):
    start = time.perf_counter()
    df = read_partner_percentages(partner_workbook)
    return df, time.perf_counter() - start


def _run_k2_part2_worker(federal_workbook: str):
    start = time.perf_counter()
    df = transform_k2part2(read_k2part2_range(federal_workbook, "k2Part2"))
    return df, time.perf_counter() - start


def _run_k2_partx_worker(federal_workbook: str):
    start = time.perf_counter()
    df = transform_k2partx(read_k2partx_range(federal_workbook, "k2PartX"))
    return df, time.perf_counter() - start


def _run_alloc_part2_worker(r_and_b_df, k2_part2_df, alloc_part2_output_csv: str):
    start = time.perf_counter()
    df = join_part2(
        r_and_b_df=r_and_b_df,
        k2_df=k2_part2_df,
        output_csv=Path(alloc_part2_output_csv),
    )
    return df, time.perf_counter() - start


def _run_alloc_partx_worker(r_and_b_df, k2_partx_df, alloc_partx_output_csv: str):
    start = time.perf_counter()
    df = join_partx(
        r_and_b_df=r_and_b_df,
        k2_df=k2_partx_df,
        output_csv=Path(alloc_partx_output_csv),
    )
    return df, time.perf_counter() - start


@contextmanager
def _stage(label: str):
    print(f"=== Running {label} ===")
    start = time.perf_counter()
    yield
    elapsed = time.perf_counter() - start
    _TIMINGS.append((label, elapsed))
    print(f"    [{label} took {elapsed:.2f}s]")


def main() -> int:
    overall_start = time.perf_counter()
    print(f"Python: {sys.version.split()[0]}  exe: {sys.executable}")

    input_dir = ROOT.parent / "data" / "input"
    output_dir = ROOT.parent / "data" / "output"

    federal_workbook = find_federal_workpaper(input_dir)
    partner_workbook = find_partner_info_capital(input_dir)

    print("=== Running allocItems.py, partnerPercentages.py, k2Part2.py, and k2PartX.py in parallel ===")
    parallel_extract_start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=4) as executor:
        alloc_future = executor.submit(
            _run_alloc_items_worker,
            str(federal_workbook),
            str(output_dir / "activity_info_output.csv"),
        )
        partner_future = executor.submit(
            _run_partner_percentages_worker,
            str(partner_workbook),
        )
        k2_part2_future = executor.submit(_run_k2_part2_worker, str(federal_workbook))
        k2_partx_future = executor.submit(_run_k2_partx_worker, str(federal_workbook))

        alloc_df, alloc_elapsed = alloc_future.result()
        partner_df, partner_elapsed = partner_future.result()
        k2_part2_df, k2_part2_elapsed = k2_part2_future.result()
        k2_partx_df, k2_partx_elapsed = k2_partx_future.result()

    partner_df.to_csv(output_dir / "partner_percentages_transformed.csv", index=False)
    k2_part2_df.to_csv(output_dir / "k2Part2_transformed.csv", index=False)
    k2_partx_df.to_csv(output_dir / "k2PartX_transformed.csv", index=False)

    _TIMINGS.append(("allocItems.py", alloc_elapsed))
    _TIMINGS.append(("partnerPercentages.py", partner_elapsed))
    _TIMINGS.append(("k2Part2.py", k2_part2_elapsed))
    _TIMINGS.append(("k2PartX.py", k2_partx_elapsed))
    print(f"    [allocItems.py took {alloc_elapsed:.2f}s]")
    print(f"    [partnerPercentages.py took {partner_elapsed:.2f}s]")
    print(f"    [k2Part2.py took {k2_part2_elapsed:.2f}s]")
    print(f"    [k2PartX.py took {k2_partx_elapsed:.2f}s]")
    print(f"    [parallel extract group took {time.perf_counter() - parallel_extract_start:.2f}s]")

    with _stage("allocation.py"):
        allocation_result = join_allocations(
            alloc_df=alloc_df,
            partners_df=partner_df,
            output_csv=output_dir / "allocation_output.csv",
            diff_summary_csv=output_dir / "allocation_difference_summary.csv",
            r_and_b_csv=output_dir / "rAndb.csv",
        )

    print("=== Running allocPart2.py and allocPartX.py in parallel ===")
    parallel_alloc_parts_start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=2) as executor:
        part2_future = executor.submit(
            _run_alloc_part2_worker,
            allocation_result["r_and_b"],
            k2_part2_df,
            str(output_dir / "allocPart2_output.csv"),
        )
        partx_future = executor.submit(
            _run_alloc_partx_worker,
            allocation_result["r_and_b"],
            k2_partx_df,
            str(output_dir / "allocPartX_output.csv"),
        )

        part2_df, part2_elapsed = part2_future.result()
        partx_df, partx_elapsed = partx_future.result()

    _TIMINGS.append(("allocPart2.py", part2_elapsed))
    _TIMINGS.append(("allocPartX.py", partx_elapsed))
    print(f"    [allocPart2.py took {part2_elapsed:.2f}s]")
    print(f"    [allocPartX.py took {partx_elapsed:.2f}s]")
    print(f"    [parallel alloc parts group took {time.perf_counter() - parallel_alloc_parts_start:.2f}s]")

    with _stage("make_workbook.py"):
        build_workbook(
            dataframes={
                "allocItems": alloc_df,
                "partnerPercentages": partner_df,
                "k2Part2": k2_part2_df,
                "k2PartX": k2_partx_df,
                "allocation": allocation_result["combined"],
                "differenceSummary": allocation_result["diff_summary"],
                "rAndb": allocation_result["r_and_b"],
                "part2Setup": part2_df,
                "partXSetup": partx_df,
            },
            output_path=output_dir / "allocations.xlsx",
        )

    total = time.perf_counter() - overall_start
    print("\n=== Timing summary ===")
    for label, elapsed in _TIMINGS:
        print(f"  {label:24s} {elapsed:7.2f}s")
    print(f"  {'TOTAL':24s} {total:7.2f}s")
    print("\nAll done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
