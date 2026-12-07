"""Run every CARA preprocessing module in order and print a one-line status per dataset.

Usage (from the repository root):
    python ml/preprocessing/run_all.py            # all datasets
    python ml/preprocessing/run_all.py battery    # only modules whose name contains "battery"

Each module is independent: a failure in one is reported and the others still run. Exit code 1 if any failed.
"""

from __future__ import annotations

import sys
import time
import traceback

import battery_nasa_rw
import driver_drivedb
import engine_cmapss
import environment_stats19
import machine_ai4i
import traffic_i94
import vehicle_ved

MODULES = {
    "battery_soh": battery_nasa_rw, "engine_cmapss": engine_cmapss, "machine_ai4i": machine_ai4i,
    "vehicle_ved": vehicle_ved, "driver_drivedb": driver_drivedb, "environment_stats19": environment_stats19,
    "traffic_i94": traffic_i94,
}


def main(argv: list[str]) -> int:
    selected = {k: m for k, m in MODULES.items() if not argv or any(a in k for a in argv)}
    failed = []
    for name, module in selected.items():
        t0 = time.perf_counter()
        try:
            module.run()
            print(f"[ OK ] {name} ({time.perf_counter() - t0:.1f} s)")
        except Exception:  # noqa: BLE001 - report and continue with the other datasets
            failed.append(name)
            traceback.print_exc()
            print(f"[FAIL] {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
