"""Engine-degradation preprocessing: NASA C-MAPSS (FD001-FD004). PROXY dataset: simulated aircraft turbofans.

Input : dataset/vehicle/engine_degradation_nasa_cmapss/extracted/{train,test,RUL}_FD00x.txt
Output: dataset/processed/engine_cmapss/
  - cmapss_train.csv            every training cycle with RUL targets
  - cmapss_test.csv             every test cycle with RUL targets (from NASA's RUL_FD00x.txt)
  - cmapss_test_last_cycle.csv  last cycle of each test engine: the standard benchmark evaluation set
  - quality_report.json

Targets
-------
- ``rul``         remaining useful life in cycles (training: last cycle - cycle; test: NASA's true RUL at the last
                  cycle + cycles remaining in the record).
- ``rul_capped``  min(rul, 125). The 125-cycle cap is a widely used convention in the C-MAPSS literature (engines
                  show no measurable degradation early in life); it is a modelling choice, not a NASA label.
- ``health_pct``  rul_capped / 125 x 100. ENGINEERING-DERIVED health label for CARA's 0-100 health scale, defined
                  here. It is not provided by NASA and must be described as derived wherever it is used.

Engines are independent time series: split by ``subset`` + ``unit``, never by shuffled rows.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from common import get_logger, output_dir, raw_path, write_csv, write_report

NAME = "engine_cmapss"
SUBSETS = ("FD001", "FD002", "FD003", "FD004")
RUL_CAP = 125
COLUMNS = ["unit", "cycle", "op_setting_1", "op_setting_2", "op_setting_3"] + [f"sensor_{i}" for i in range(1, 22)]
SUBSET_INFO = {
    "FD001": "1 operating condition, 1 fault mode (HPC degradation)",
    "FD002": "6 operating conditions, 1 fault mode (HPC degradation)",
    "FD003": "1 operating condition, 2 fault modes (HPC + fan degradation)",
    "FD004": "6 operating conditions, 2 fault modes (HPC + fan degradation)",
}
log = get_logger(NAME)
SRC = ("vehicle", "engine_degradation_nasa_cmapss", "extracted")


def _read(fname: str) -> pd.DataFrame:
    df = pd.read_csv(raw_path(*SRC, fname), sep=r"\s+", header=None)
    if df.shape[1] != len(COLUMNS):
        raise ValueError(f"{fname}: expected {len(COLUMNS)} columns, found {df.shape[1]}")
    df.columns = COLUMNS
    return df


def _add_targets(df: pd.DataFrame, rul_at_end: pd.Series | None = None) -> pd.DataFrame:
    last = df.groupby("unit")["cycle"].transform("max")
    df["rul"] = last - df["cycle"]
    if rul_at_end is not None:
        df["rul"] += df["unit"].map(rul_at_end)
    df["rul_capped"] = df["rul"].clip(upper=RUL_CAP)
    df["health_pct"] = df["rul_capped"] / RUL_CAP * 100.0
    return df


def run() -> dict:
    out = output_dir(NAME)
    trains, tests, per_subset = [], [], {}
    for sub in SUBSETS:
        tr = _add_targets(_read(f"train_{sub}.txt"))
        te_raw = _read(f"test_{sub}.txt")
        rul = pd.read_csv(raw_path(*SRC, f"RUL_{sub}.txt"), header=None, sep=r"\s+")[0]
        if len(rul) != te_raw["unit"].nunique():
            raise ValueError(f"{sub}: RUL file has {len(rul)} rows, test has {te_raw['unit'].nunique()} engines")
        te = _add_targets(te_raw, pd.Series(rul.values, index=np.arange(1, len(rul) + 1)))
        for d in (tr, te):
            d.insert(0, "subset", sub)
        sensors = [c for c in COLUMNS if c.startswith("sensor_")]
        std = tr[sensors].std()
        per_subset[sub] = {
            "description": SUBSET_INFO[sub],
            "train_engines": tr["unit"].nunique(), "train_rows": len(tr),
            "test_engines": te["unit"].nunique(), "test_rows": len(te),
            "train_life_cycles": {"min": tr.groupby("unit")["cycle"].max().min(), "max": tr.groupby("unit")["cycle"].max().max()},
            "missing_values": int(tr.isna().sum().sum() + te.isna().sum().sum()),
            "duplicate_rows": int(tr.duplicated(["unit", "cycle"]).sum() + te.duplicated(["unit", "cycle"]).sum()),
            "near_constant_sensors_train": std[std < 1e-4].index.tolist(),
        }
        trains.append(tr)
        tests.append(te)
    train, test = pd.concat(trains, ignore_index=True), pd.concat(tests, ignore_index=True)
    test_last = test.loc[test.groupby(["subset", "unit"])["cycle"].idxmax()].reset_index(drop=True)
    write_csv(train, out / "cmapss_train.csv", log)
    write_csv(test, out / "cmapss_test.csv", log)
    write_csv(test_last, out / "cmapss_test_last_cycle.csv", log)
    report = {
        "source": "NASA PCoE C-MAPSS Turbofan Engine Degradation Simulation Data Set",
        "match": "PROXY: simulated aircraft turbofan engines, not passenger-car engines",
        "outputs": ["cmapss_train.csv", "cmapss_test.csv", "cmapss_test_last_cycle.csv"],
        "per_subset": per_subset,
        "assumptions": [
            f"rul_capped = min(rul, {RUL_CAP}); a literature convention, not a NASA label.",
            f"health_pct = rul_capped / {RUL_CAP} x 100: engineering-derived, defined by CARA.",
            "Near-constant sensors are reported, not dropped: dropping is a per-model feature-selection decision.",
        ],
        "split_guidance": "Split by engine (subset + unit). Evaluate on cmapss_test_last_cycle.csv for comparability with published results.",
    }
    write_report(NAME, report, log)
    return report


if __name__ == "__main__":
    run()
