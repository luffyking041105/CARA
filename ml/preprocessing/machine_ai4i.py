"""Failure-classification preprocessing: AI4I 2020. PROXY dataset: synthetic milling machine, not a vehicle.

Input : dataset/vehicle/machine_failure_ai4i_2020/extracted/ai4i2020.csv
Output: dataset/processed/machine_ai4i/
  - ai4i_clean.csv       snake_case columns, Celsius temperatures, label-consistency flags
  - quality_report.json

Used only to build and test the Random Forest / XGBoost training pipeline (imbalance handling, metrics, feature
importance). Results on it must never be reported as vehicle-health results.

Label notes
-----------
The publisher's ``machine_failure`` flag is kept unchanged as the target. Two inconsistencies are flagged, not fixed:
  - ``failure_without_mode``: machine_failure = 1 but no failure-mode flag is set.
  - ``mode_without_failure``: a failure-mode flag is set (RNF in practice) but machine_failure = 0.
Identifier columns (``udi``, ``product_id``) must not be used as features.
"""

from __future__ import annotations

import pandas as pd

from common import get_logger, output_dir, percentile_profile, raw_path, write_csv, write_report

NAME = "machine_ai4i"
log = get_logger(NAME)
RENAME = {
    "UDI": "udi", "Product ID": "product_id", "Type": "product_quality",
    "Air temperature [K]": "air_temperature_k", "Process temperature [K]": "process_temperature_k",
    "Rotational speed [rpm]": "rotational_speed_rpm", "Torque [Nm]": "torque_nm", "Tool wear [min]": "tool_wear_min",
    "Machine failure": "machine_failure", "TWF": "failure_tool_wear", "HDF": "failure_heat_dissipation",
    "PWF": "failure_power", "OSF": "failure_overstrain", "RNF": "failure_random",
}
MODES = ["failure_tool_wear", "failure_heat_dissipation", "failure_power", "failure_overstrain", "failure_random"]


def run() -> dict:
    df = pd.read_csv(raw_path("vehicle", "machine_failure_ai4i_2020", "extracted", "ai4i2020.csv"))
    missing_cols = set(RENAME) - set(df.columns)
    if missing_cols:
        raise ValueError(f"unexpected schema, missing {missing_cols}")
    df = df.rename(columns=RENAME)
    df["air_temperature_c"] = df["air_temperature_k"] - 273.15
    df["process_temperature_c"] = df["process_temperature_k"] - 273.15
    df["power_w"] = df["torque_nm"] * df["rotational_speed_rpm"] * 2 * 3.141592653589793 / 60  # mechanical power
    any_mode = df[MODES].sum(axis=1) > 0
    df["failure_without_mode"] = (df["machine_failure"] == 1) & ~any_mode
    df["mode_without_failure"] = (df["machine_failure"] == 0) & any_mode
    write_csv(df, output_dir(NAME) / "ai4i_clean.csv", log)
    report = {
        "source": "UCI 601 AI4I 2020 Predictive Maintenance Dataset (CC BY 4.0)",
        "match": "PROXY: synthetic milling-machine data",
        "rows": len(df), "missing_values": int(df.isna().sum().sum()),
        "duplicate_product_ids": int(df["product_id"].duplicated().sum()),
        "target_distribution": df["machine_failure"].value_counts().to_dict(),
        "failure_rate_pct": df["machine_failure"].mean() * 100,
        "failure_mode_counts": df[MODES].sum().to_dict(),
        "label_inconsistencies": {"failure_without_mode": int(df["failure_without_mode"].sum()),
                                  "mode_without_failure": int(df["mode_without_failure"].sum())},
        "product_quality_counts": df["product_quality"].value_counts().to_dict(),
        "feature_profiles": {c: percentile_profile(df[c]) for c in
                             ["air_temperature_c", "process_temperature_c", "rotational_speed_rpm", "torque_nm", "tool_wear_min"]},
        "assumptions": [
            "power_w = torque x angular speed is a derived feature (physics), added for convenience.",
            "Label inconsistencies are flagged, not corrected.",
            "Strong class imbalance: use stratified splits and report precision / recall / F1, not accuracy alone.",
        ],
    }
    write_report(NAME, report, log)
    return report


if __name__ == "__main__":
    run()
