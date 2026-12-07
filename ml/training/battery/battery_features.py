"""Leakage-free features for battery SOH models (NASA Randomized Battery Usage 2, cells RW3-RW6).

The SOH label of a check comes from its 2 A reference discharge. Any quantity measured DURING that reference test
(duration, energy, mean voltage) is a re-expression of the label and is therefore NOT used. Features are built only
from ordinary random-walk (RW) operation since the previous check, i.e. what an on-board battery management system
could observe during normal use.

Two feature sets (reported separately, as an ablation):
  USAGE_FEATURES       how much and how long the cell has been used  -> SOH *prognosis* from usage
  OPERATION_FEATURES   usage + charge / discharge behaviour in normal use -> SOH *estimation* (BMS-style)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from common_training import processed

USAGE_FEATURES = ["cumulative_ah_discharged", "rw_cycles_completed", "elapsed_days", "rw_temp_mean_c"]
OPERATION_FEATURES = USAGE_FEATURES + [
    "rw_charge_ah_mean", "rw_charge_duration_mean_min", "rw_discharge_ah_per_cycle", "rw_discharge_voltage_mean_v",
    "rw_discharge_current_mean_a", "rw_temp_max_c",
]
# rw_post_discharge_rest_voltage_mean_v is computed but not used: it is missing for ~40 % of checks.
TARGET = "soh_pct"


def build_battery_table() -> pd.DataFrame:
    refs = pd.read_csv(processed("battery_soh", "battery_reference_cycles.csv"), parse_dates=["datetime"])
    steps = pd.read_csv(processed("battery_soh", "battery_step_summary.csv"))
    rows = []
    for cell, r in refs[refs["complete"]].groupby("cell"):
        st = steps[steps["cell"] == cell]
        prev = -1
        for _, ref in r.sort_values("step_index").iterrows():
            win = st[(st["step_index"] > prev) & (st["step_index"] < ref["step_index"])]
            prev = ref["step_index"]
            chg = win[win["comment"] == "charge (after random walk discharge)"]
            dis = win[win["comment"] == "discharge (random walk)"]
            rest = win[win["comment"] == "rest post random walk discharge"]
            rw = pd.concat([chg, dis])
            n_cycles = max(len(chg), 1)
            rows.append({
                "cell": cell, "reference_index": ref["reference_index"], "datetime": ref["datetime"],
                "cumulative_ah_discharged": ref["cumulative_ah_discharged"],
                "rw_cycles_completed": ref["rw_cycles_completed"], "elapsed_days": ref["elapsed_days"],
                "rw_charge_ah_mean": chg["charge_ah"].abs().mean(),
                "rw_charge_duration_mean_min": chg["duration_s"].mean() / 60,
                "rw_discharge_ah_per_cycle": dis["charge_ah"].sum() / n_cycles,
                "rw_discharge_voltage_mean_v": dis["mean_voltage_v"].mean(),
                "rw_discharge_current_mean_a": dis["mean_current_a"].mean(),
                "rw_post_discharge_rest_voltage_mean_v": rest["mean_voltage_v"].mean(),
                "rw_temp_mean_c": rw["mean_temperature_c"].mean(), "rw_temp_max_c": rw["max_temperature_c"].max(),
                "rw_window_steps": len(win), "soh_pct": ref["soh_pct"], "capacity_ah": ref["capacity_ah"],
            })
    df = pd.DataFrame(rows)
    # Reference checks often come in back-to-back pairs with no random-walk use between them. A battery management
    # system would then still hold the statistics of the most recent normal-use window, so carry them forward within a
    # cell (never across cells, never backwards in time). Checks before any normal use stay NaN.
    op_only = [c for c in OPERATION_FEATURES if c not in USAGE_FEATURES] + ["rw_temp_mean_c"]
    df["has_operation_window"] = df["rw_charge_ah_mean"].notna()
    df.loc[~df["has_operation_window"], op_only] = np.nan
    df[op_only] = df.groupby("cell")[op_only].ffill()
    return df.reset_index(drop=True)


if __name__ == "__main__":
    t = build_battery_table()
    print(t.shape)
    print(t.groupby("cell")[["has_operation_window"]].mean())
    print(t[OPERATION_FEATURES + [TARGET]].describe().T.round(3).to_string())
    print(t[OPERATION_FEATURES + [TARGET]].corr()[TARGET].round(3).to_string())
