"""Run all ETL scripts in complete parallel as independent subprocesses."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ETL = ROOT / "etl"

# Each script runs as its own OS process -> true parallelism (no GIL contention).
SCRIPTS = [
    ETL / "allocItems.py",
    ETL / "k2PartX.py",
    ETL / "k2Part2.py",
    ETL / "partnerPercentages.py",
]

# These depend on the parallel outputs and run sequentially afterwards.
DEPENDENT_STEPS = [
    ETL / "allocation.py",     # join allocItems + partnerPercentages
    ETL / "allocPart2.py",     # join rAndb + k2Part2
    ETL / "allocPartX.py",     # join rAndb + k2PartX
    ETL / "make_workbook.py",  # consolidate all CSVs into allocations.xlsx
]


def main() -> int:
    procs = []
    for script in SCRIPTS:
        proc = subprocess.Popen(
            [sys.executable, str(script)],
            cwd=str(script.parent),
        )
        procs.append((script, proc))

    # Wait for all to finish.
    failures = []
    for script, proc in procs:
        ret = proc.wait()
        status = "OK" if ret == 0 else f"FAILED (exit {ret})"
        print(f"[{status}] {script.name}")
        if ret != 0:
            failures.append(script.name)

    if failures:
        print(f"\n{len(failures)} script(s) failed: {', '.join(failures)}")
        return 1

    print("\nAll parallel scripts completed successfully.")

    # Dependent steps (run sequentially, in order, after the parallel ETL).
    for step in DEPENDENT_STEPS:
        print(f"\n=== Running {step.name} ===")
        ret = subprocess.run(
            [sys.executable, str(step)], cwd=str(step.parent)
        ).returncode
        if ret != 0:
            print(f"[FAILED (exit {ret})] {step.name}")
            return 1
        print(f"[OK] {step.name}")

    print("\nAll done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
