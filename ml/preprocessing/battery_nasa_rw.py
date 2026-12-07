"""Battery SOH preprocessing: NASA Randomized Battery Usage 2 (cells RW3-RW6).

Input : dataset/vehicle/battery_aging_nasa_randomized_usage/extracted/.../data/Matlab/RW{3..6}.mat
Output: dataset/processed/battery_soh/
  - battery_reference_cycles.csv  one row per 2 A reference discharge (the capacity checkpoints): SOH label + features
  - battery_step_summary.csv      one row per charge / discharge / rest step (all steps, chronological)
  - quality_report.json

SOH definition (documented assumption)
--------------------------------------
CARA's formula is SOH = C_current / C_rated x 100. NASA does not publish a rated capacity for these 18650 cells, so
``soh_pct`` uses each cell's FIRST measured reference capacity as C_rated (SOH = 100 % at the first check).
``capacity_ah`` is kept so another reference can be applied later without reprocessing.

Capacity is the charge delivered in the reference discharge (2 A constant current down to 3.2 V):
    capacity_ah = integral(current dt) / 3600
A reference discharge is flagged ``complete = False`` if its final voltage is above 3.25 V (it did not reach the
3.2 V cut-off) or it lasted under 10 minutes; such rows are kept but excluded from ``soh_pct``.

The data are chronological per cell. Models must split by cell or by time, never by shuffled rows.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd
import scipy.io as sio

from common import get_logger, output_dir, raw_path, write_csv, write_report

NAME = "battery_soh"
CELLS = ("RW3", "RW4", "RW5", "RW6")
MAT_DIR = ("vehicle", "battery_aging_nasa_randomized_usage", "extracted",
           "Battery_Uniform_Distribution_Discharge_Room_Temp_DataSet_2Post", "data", "Matlab")
CUTOFF_V_TOL = 3.25
MIN_REF_DURATION_S = 600
log = get_logger(NAME)


TEMP_VALID_C = (-20.0, 80.0)  # plausible lab range; the logger emits values such as -4094 when the sensor drops out
_glitches = {"temperature_samples_masked": 0}


def _arr(x) -> np.ndarray:
    return np.atleast_1d(np.asarray(x, dtype=float))


def _clean_temp(temp: np.ndarray) -> np.ndarray:
    bad = (temp < TEMP_VALID_C[0]) | (temp > TEMP_VALID_C[1])
    _glitches["temperature_samples_masked"] += int(bad.sum())
    return np.where(bad, np.nan, temp)


def _nan_stat(fn, x: np.ndarray) -> float:
    return float(fn(x)) if np.isfinite(x).any() else float("nan")


def _integral(y: np.ndarray, t: np.ndarray) -> float:
    return float(np.trapezoid(y, t)) if y.size > 1 else 0.0


def _parse_date(s: str) -> pd.Timestamp:
    return pd.Timestamp(datetime.strptime(s.strip(), "%d-%b-%Y %H:%M:%S"))


def process_cell(cell: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    data = sio.loadmat(raw_path(*MAT_DIR, f"{cell}.mat"), simplify_cells=True)["data"]
    steps = data["step"]
    step_rows, ref_rows = [], []
    cum_ah_discharged = 0.0
    rw_cycles = 0  # completed random-walk cycles = number of recharges after a random-walk discharge
    for idx, s in enumerate(steps):
        t_rel, t_abs = _arr(s["relativeTime"]), _arr(s["time"])
        v, i, temp = _arr(s["voltage"]), _arr(s["current"]), _clean_temp(_arr(s["temperature"]))
        ah = _integral(i, t_rel) / 3600.0
        row = {
            "cell": cell, "step_index": idx, "type": s["type"], "comment": s["comment"],
            "start_datetime": _parse_date(s["date"]), "start_time_s": float(t_abs[0]),
            "duration_s": float(t_rel[-1] - t_rel[0]) if t_rel.size > 1 else 0.0, "n_samples": int(t_rel.size),
            "charge_ah": ah, "mean_current_a": float(i.mean()), "mean_voltage_v": float(v.mean()),
            "min_voltage_v": float(v.min()), "max_voltage_v": float(v.max()),
            "mean_temperature_c": _nan_stat(np.nanmean, temp), "max_temperature_c": _nan_stat(np.nanmax, temp),
        }
        step_rows.append(row)
        if s["type"] == "D":
            cum_ah_discharged += max(ah, 0.0)
        if s["comment"] == "charge (after random walk discharge)":
            rw_cycles += 1
        if s["comment"] == "reference discharge":
            complete = (v[-1] <= CUTOFF_V_TOL) and (row["duration_s"] >= MIN_REF_DURATION_S)
            ref_rows.append({
                "cell": cell, "step_index": idx, "datetime": row["start_datetime"],
                "elapsed_days": row["start_time_s"] / 86400.0, "rw_cycles_completed": rw_cycles,
                "cumulative_ah_discharged": cum_ah_discharged, "capacity_ah": ah,
                "energy_wh": _integral(v * i, t_rel) / 3600.0, "duration_s": row["duration_s"],
                "mean_voltage_v": row["mean_voltage_v"], "end_voltage_v": float(v[-1]),
                "mean_temperature_c": row["mean_temperature_c"], "max_temperature_c": row["max_temperature_c"],
                "complete": bool(complete),
            })
    refs = pd.DataFrame(ref_rows)
    valid = refs[refs["complete"]]
    if valid.empty:
        raise ValueError(f"{cell}: no complete reference discharge found")
    c_ref = float(valid["capacity_ah"].iloc[0])
    refs["reference_capacity_ah"] = c_ref
    refs["soh_pct"] = np.where(refs["complete"], refs["capacity_ah"] / c_ref * 100.0, np.nan)
    refs.insert(1, "reference_index", np.arange(len(refs)))
    return refs, pd.DataFrame(step_rows)


def run() -> dict:
    out = output_dir(NAME)
    refs, steps = zip(*(process_cell(c) for c in CELLS))
    refs_df, steps_df = pd.concat(refs, ignore_index=True), pd.concat(steps, ignore_index=True)
    write_csv(refs_df, out / "battery_reference_cycles.csv", log)
    write_csv(steps_df, out / "battery_step_summary.csv", log)
    per_cell = {}
    for cell, g in refs_df.groupby("cell"):
        ok = g[g["complete"]]
        per_cell[cell] = {
            "reference_discharges": len(g), "complete": int(len(ok)), "incomplete_step_indices": g.loc[~g["complete"], "step_index"].tolist(),
            "first_capacity_ah": ok["capacity_ah"].iloc[0], "last_capacity_ah": ok["capacity_ah"].iloc[-1],
            "last_soh_pct": ok["soh_pct"].iloc[-1], "rw_cycles_at_last_reference": int(g["rw_cycles_completed"].iloc[-1]),
            "first_datetime": g["datetime"].min(), "last_datetime": g["datetime"].max(),
            "soh_monotonic_violations": int((ok["soh_pct"].diff() > 2.0).sum()),
        }
    report = {
        "source": "NASA PCoE Randomized Battery Usage 2: Room Temperature Random Walk (US Government Works)",
        "outputs": ["battery_reference_cycles.csv", "battery_step_summary.csv"],
        "rows": {"reference_cycles": len(refs_df), "steps": len(steps_df)},
        "per_cell": per_cell,
        "temperature_glitches": {**_glitches, "valid_range_c": TEMP_VALID_C,
                                 "note": "Out-of-range temperature samples (e.g. -4094) set to NaN before step statistics."},
        "assumptions": [
            "SOH uses each cell's first complete reference capacity as C_rated, because NASA publishes no rated capacity.",
            "capacity_ah = integral of current over the 2 A reference discharge / 3600.",
            f"Reference discharge counted complete if end voltage <= {CUTOFF_V_TOL} V and duration >= {MIN_REF_DURATION_S} s.",
            "rw_cycles_completed counts 'charge (after random walk discharge)' steps before the reference. This gives about 18 "
            "recharges between reference checks, whereas NASA's README says references follow every 50 random-walk cycles; "
            "NASA likely counts 5-minute discharge pulses or another unit. Treat it as a usage index, and prefer "
            "cumulative_ah_discharged as the physical usage feature.",
            "soh_monotonic_violations counts SOH increases of more than 2 points between consecutive checks (capacity recovery after rest is physically possible; these are flagged, not removed).",
        ],
        "split_guidance": "Chronological data: split by cell (e.g. leave-one-cell-out) or by time. Never shuffle rows.",
        "size_warning": "Only about 140 labelled SOH points across 4 cells: an LSTM on these alone is small; report it as such.",
    }
    write_report(NAME, report, log)
    return report


if __name__ == "__main__":
    run()
